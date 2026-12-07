import json
import statistics
import urllib.error
import urllib.request
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import extract, func
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import (
    Bill,
    Category,
    CategoryRule,
    ChallengeProgress,
    FinancialAlert,
    FinancialHealthScore,
    SavingsChallenge,
    SavingsGoal,
    Transaction,
    UserBadge,
)
from app.utils import (
    compute_budget_items,
    compute_net_worth,
    format_inr,
    recent_months,
)

BUILTIN_CATEGORY_KEYWORDS = {
    "Food": ("zomato", "swiggy", "restaurant", "cafe", "coffee", "pizza", "burger", "domino", "kfc", "mcdonald", "biryani", "lunch", "dinner", "breakfast"),
    "Groceries": ("bigbasket", "blinkit", "zepto", "instamart", "dmart", "reliance fresh", "supermarket", "grocery", "groceries", "vegetables", "milk"),
    "Transportation": ("uber", "ola", "rapido", "metro", "petrol", "diesel", "fuel", "irctc", "train", "bus", "auto", "cab", "parking", "fastag"),
    "Shopping": ("amazon", "flipkart", "myntra", "ajio", "meesho", "nykaa", "mall", "clothes", "shoes", "electronics"),
    "Electricity": ("electricity", "bescom", "tata power", "adani electricity", "mseb", "power bill"),
    "Internet": ("airtel", "jio", "bsnl", "vi ", "vodafone", "act fibernet", "broadband", "wifi", "internet", "recharge"),
    "Entertainment": ("netflix", "spotify", "prime video", "hotstar", "youtube", "bookmyshow", "movie", "cinema", "gaming"),
    "Healthcare": ("apollo", "pharmeasy", "1mg", "medplus", "pharmacy", "hospital", "clinic", "doctor", "medicine", "lab test"),
    "Rent": ("rent", "landlord", "nobroker", "pg rent", "hostel"),
    "Education": ("udemy", "coursera", "tuition", "college", "school", "exam", "books", "stationery"),
    "Travel": ("flight", "indigo", "air india", "makemytrip", "goibibo", "hotel", "airbnb", "oyo", "trip"),
    "Bills": ("water bill", "gas bill", "lpg", "indane", "hp gas", "maintenance", "emi", "insurance"),
    "Salary": ("salary", "payroll", "stipend", "paycheck"),
    "Freelancing": ("freelance", "upwork", "fiverr", "client payment", "consulting"),
    "Investments": ("dividend", "mutual fund", "interest", "stock", "sip return"),
}


def suggest_category_for_title(user_id: int, title: str, tx_type: str = "expense") -> dict | None:
    """Suggest a category from user-learned rules first, then built-in keywords."""
    text = (title or "").strip().lower()
    if not text:
        return None

    user_cats = Category.query.filter_by(user_id=user_id, type=tx_type).all()
    cats_by_id = {c.id: c for c in user_cats}
    cats_by_name = {c.name.lower(): c for c in user_cats}

    # 1. User-learned rules take highest precedence
    rules = CategoryRule.query.filter_by(user_id=user_id).all()
    for rule in rules:
        if rule.keyword in text and rule.category_id in cats_by_id:
            cat = cats_by_id[rule.category_id]
            return {
                "category_id": cat.id,
                "category_name": cat.name,
                "matched_keyword": rule.keyword,
                "source": "learned_rule",
            }

    # 2. Built-in keyword mapping
    for cat_name, keywords in BUILTIN_CATEGORY_KEYWORDS.items():
        cat = cats_by_name.get(cat_name.lower())
        if not cat:
            continue
        for kw in keywords:
            if kw in text:
                return {
                    "category_id": cat.id,
                    "category_name": cat.name,
                    "matched_keyword": kw,
                    "source": "builtin_keyword",
                }
    return None


def learn_category_rule(user_id: int, title: str, category_id: int) -> None:
    """Persist the primary merchant/keyword from title for user-specific auto-categorization."""
    tokens = [t.strip(".,-_:;!?'\"()").lower() for t in (title or "").split()]
    stopwords = {"paid", "for", "the", "and", "with", "from", "to", "bill", "payment", "monthly"}
    candidates = [t for t in tokens if len(t) >= 3 and t not in stopwords and not t.isdigit()]
    if not candidates:
        return
    keyword = candidates[0][:80]
    existing = CategoryRule.query.filter_by(user_id=user_id, keyword=keyword).first()
    if existing:
        existing.category_id = category_id
    else:
        db.session.add(CategoryRule(user_id=user_id, keyword=keyword, category_id=category_id))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()


def compute_expense_predictions(user_id: int) -> dict:
    """Statistical monthly and category-wise expense forecast from MySQL history."""
    today = date.today()
    months = recent_months(6, ref_date=today)
    # Exclude current in-progress month if we have >=2 earlier months, otherwise include all with data
    start_bound = date(months[0][0], months[0][1], 1)

    rows = (
        db.session.query(
            extract("year", Transaction.transaction_date).label("yr"),
            extract("month", Transaction.transaction_date).label("mo"),
            Category.id.label("cat_id"),
            Category.name.label("cat_name"),
            func.coalesce(func.sum(Transaction.amount), 0).label("total"),
        )
        .join(Category, Transaction.category_id == Category.id)
        .filter(
            Transaction.user_id == user_id,
            Transaction.transaction_type == "expense",
            Transaction.transaction_date >= start_bound,
        )
        .group_by("yr", "mo", Category.id, Category.name)
        .all()
    )

    if not rows:
        return {
            "has_sufficient_data": False,
            "months_analyzed": 0,
            "confidence": "Insufficient Data",
            "basis": "No expense transactions recorded yet. Add at least 2 months of expenses to generate forecasts.",
            "historical_avg": 0.0,
            "predicted_total": 0.0,
            "categories": [],
        }

    month_totals = {}
    cat_monthly = {}
    for r in rows:
        ym = (int(r.yr), int(r.mo))
        amt = float(r.total)
        month_totals[ym] = month_totals.get(ym, 0.0) + amt
        cat_monthly.setdefault(r.cat_name, {})[ym] = amt

    distinct_months = sorted(month_totals.keys())
    if len(distinct_months) < 2:
        only_total = list(month_totals.values())[0]
        return {
            "has_sufficient_data": False,
            "months_analyzed": 1,
            "confidence": "Low (1 month of data)",
            "basis": "Only 1 month of expense history exists. At least 2 months of historical data are needed for reliable trend forecasting.",
            "historical_avg": round(only_total, 2),
            "predicted_total": round(only_total, 2),
            "categories": [
                {
                    "category": name,
                    "historical_avg": round(sum(m.values()) / len(m), 2),
                    "predicted": round(sum(m.values()) / len(m), 2),
                }
                for name, m in sorted(cat_monthly.items(), key=lambda x: sum(x[1].values()), reverse=True)
            ],
        }

    ordered_totals = [month_totals[ym] for ym in distinct_months]
    hist_avg = statistics.mean(ordered_totals)
    # Weighted recent mean + damped linear trend
    weights = list(range(1, len(ordered_totals) + 1))
    weighted_avg = sum(v * w for v, w in zip(ordered_totals, weights)) / sum(weights)
    stdev = statistics.pstdev(ordered_totals) if len(ordered_totals) > 1 else 0.0
    cv = (stdev / hist_avg) if hist_avg > 0 else 1.0
    confidence = "High" if len(distinct_months) >= 4 and cv < 0.25 else ("Moderate" if len(distinct_months) >= 2 else "Low")

    cat_predictions = []
    for cat_name, ym_map in cat_monthly.items():
        vals = [ym_map.get(ym, 0.0) for ym in distinct_months]
        c_avg = statistics.mean(vals)
        c_weighted = sum(v * w for v, w in zip(vals, weights)) / sum(weights)
        cat_predictions.append(
            {
                "category": cat_name,
                "historical_avg": round(c_avg, 2),
                "predicted": round(max(c_weighted, 0.0), 2),
            }
        )
    cat_predictions.sort(key=lambda x: x["predicted"], reverse=True)

    return {
        "has_sufficient_data": True,
        "months_analyzed": len(distinct_months),
        "confidence": confidence,
        "basis": f"Weighted moving average across {len(distinct_months)} active month(s) of MySQL expense history (more recent months weighted higher).",
        "historical_avg": round(hist_avg, 2),
        "predicted_total": round(max(weighted_avg, 0.0), 2),
        "categories": cat_predictions,
    }


def evaluate_unusual_spending(user_id: int) -> list[FinancialAlert]:
    """Detect category spikes and abnormally large transactions against historical averages."""
    today = date.today()
    cur_ym = (today.year, today.month)
    months = recent_months(6, ref_date=today)
    prior_months = [ym for ym in months if ym != cur_ym]
    start_bound = date(months[0][0], months[0][1], 1)

    rows = (
        db.session.query(
            extract("year", Transaction.transaction_date).label("yr"),
            extract("month", Transaction.transaction_date).label("mo"),
            Transaction.category_id,
            Category.name.label("cat_name"),
            func.coalesce(func.sum(Transaction.amount), 0).label("total"),
        )
        .join(Category, Transaction.category_id == Category.id)
        .filter(
            Transaction.user_id == user_id,
            Transaction.transaction_type == "expense",
            Transaction.transaction_date >= start_bound,
        )
        .group_by("yr", "mo", Transaction.category_id, Category.name)
        .all()
    )

    cat_history = {}
    cat_current = {}
    cat_names = {}
    for r in rows:
        ym = (int(r.yr), int(r.mo))
        amt = float(r.total)
        cat_names[r.category_id] = r.cat_name
        if ym == cur_ym:
            cat_current[r.category_id] = amt
        elif ym in prior_months:
            cat_history.setdefault(r.category_id, []).append(amt)

    for cat_id, cur_amt in cat_current.items():
        hist_vals = cat_history.get(cat_id, [])
        if len(hist_vals) < 2:
            # Avoid false alerts when historical data is insufficient
            continue
        avg_amt = statistics.mean(hist_vals)
        if avg_amt <= 0:
            continue
        increase_pct = round(((cur_amt - avg_amt) / avg_amt) * 100, 1)
        if increase_pct >= 40.0:
            key = f"spike:{today.year}-{today.month:02d}:{cat_id}"
            if not FinancialAlert.query.filter_by(user_id=user_id, alert_key=key).first():
                db.session.add(
                    FinancialAlert(
                        user_id=user_id,
                        alert_type="category_spike",
                        category_id=cat_id,
                        title=f"Unusual {cat_names[cat_id]} Spending",
                        message=f"Your {cat_names[cat_id]} expenses ({format_inr(cur_amt)}) are {increase_pct}% higher than your usual monthly average ({format_inr(avg_amt)}).",
                        severity="danger" if increase_pct >= 75 else "warning",
                        alert_key=key,
                    )
                )

    # Check single large expense in current month (> 2.5x historical avg single expense)
    hist_txs = (
        Transaction.query.filter(
            Transaction.user_id == user_id,
            Transaction.transaction_type == "expense",
            Transaction.transaction_date < date(today.year, today.month, 1),
        )
        .all()
    )
    if len(hist_txs) >= 5:
        avg_tx = statistics.mean([t.amount_float for t in hist_txs])
        cur_txs = Transaction.query.filter(
            Transaction.user_id == user_id,
            Transaction.transaction_type == "expense",
            extract("year", Transaction.transaction_date) == today.year,
            extract("month", Transaction.transaction_date) == today.month,
        ).all()
        for t in cur_txs:
            if avg_tx > 0 and t.amount_float >= avg_tx * 2.5 and t.amount_float >= 1000:
                key = f"largetx:{t.id}"
                if not FinancialAlert.query.filter_by(user_id=user_id, alert_key=key).first():
                    db.session.add(
                        FinancialAlert(
                            user_id=user_id,
                            alert_type="large_transaction",
                            category_id=t.category_id,
                            title=f"Large Expense: {t.title}",
                            message=f"'{t.title}' ({format_inr(t.amount_float)}) is significantly above your typical expense size ({format_inr(avg_tx)}).",
                            severity="warning",
                            alert_key=key,
                        )
                    )

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()

    return (
        FinancialAlert.query.filter_by(user_id=user_id, is_dismissed=False)
        .order_by(FinancialAlert.created_at.desc())
        .all()
    )


def compute_financial_health_score(user_id: int, persist: bool = True) -> dict:
    """
    Transparent educational Financial Health Score (0-100) across 5 components (20 pts each):
    1. Savings Ratio (20 pts): current/recent monthly savings vs income.
    2. Budget Adherence (20 pts): fraction of active budgets staying under limit.
    3. Spending Consistency (20 pts): stability of monthly expenses across recent months.
    4. Debt Burden (20 pts): total liabilities relative to assets + 3-month income buffer.
    5. Emergency Savings (20 pts): liquid balances + savings goals vs 3 months average expenses.
    """
    today = date.today()
    months = recent_months(3, ref_date=today)
    start_bound = date(months[0][0], months[0][1], 1)

    txs = Transaction.query.filter(
        Transaction.user_id == user_id,
        Transaction.transaction_date >= start_bound,
    ).all()

    total_inc = sum(t.amount_float for t in txs if t.transaction_type == "income")
    total_exp = sum(t.amount_float for t in txs if t.transaction_type == "expense")

    # 1. Savings Ratio (0-20)
    if total_inc > 0:
        sav_ratio = max((total_inc - total_exp) / total_inc, 0.0)
        savings_score = min(int(round((sav_ratio / 0.25) * 20)), 20)
    else:
        savings_score = 10 if total_exp == 0 else 4

    # 2. Budget Adherence (0-20)
    budgets = compute_budget_items(user_id, today.year, today.month)
    if budgets:
        adherent = sum(1 for b in budgets if b["percentage"] <= 100.0)
        under_80 = sum(1 for b in budgets if b["percentage"] < 80.0)
        budget_score = int(round((adherent / len(budgets)) * 14 + (under_80 / len(budgets)) * 6))
    else:
        budget_score = 10

    # 3. Spending Consistency (0-20)
    by_month = {}
    for t in txs:
        if t.transaction_type == "expense":
            k = (t.transaction_date.year, t.transaction_date.month)
            by_month[k] = by_month.get(k, 0.0) + t.amount_float
    if len(by_month) >= 2:
        vals = list(by_month.values())
        avg_e = statistics.mean(vals)
        cv = (statistics.pstdev(vals) / avg_e) if avg_e > 0 else 0.0
        consistency_score = max(0, min(20, int(round(20 - min(cv, 1.0) * 16))))
    else:
        consistency_score = 12

    # 4. Debt Burden (0-20)
    nw = compute_net_worth(user_id)
    assets_plus_buffer = max(nw["total_assets"], total_inc, 1.0)
    debt_ratio = nw["total_liabilities"] / assets_plus_buffer
    if nw["total_liabilities"] == 0:
        debt_score = 20
    else:
        debt_score = max(0, min(20, int(round(20 - min(debt_ratio, 1.0) * 20))))

    # 5. Emergency Savings (0-20)
    goals_saved = sum(g.current_float for g in SavingsGoal.query.filter_by(user_id=user_id).all())
    liquid = nw["wallet_assets"] + goals_saved
    avg_monthly_exp = (total_exp / max(len(by_month), 1)) if total_exp > 0 else 0.0
    target_emergency = max(avg_monthly_exp * 3, 1000.0)
    emergency_score = min(20, int(round((liquid / target_emergency) * 20)))

    overall = max(
        0,
        min(
            100,
            savings_score + budget_score + consistency_score + debt_score + emergency_score,
        ),
    )

    if persist:
        db.session.add(
            FinancialHealthScore(
                user_id=user_id,
                overall_score=overall,
                savings_score=savings_score,
                budget_score=budget_score,
                consistency_score=consistency_score,
                debt_score=debt_score,
                emergency_score=emergency_score,
            )
        )
        db.session.commit()

    habits = []
    suggestions = []
    if savings_score >= 15:
        habits.append("Healthy savings rate compared to recent income.")
    else:
        suggestions.append("Aim to save at least 20–25% of your monthly income.")
    if budget_score >= 16 and budgets:
        habits.append("Strong adherence to your monthly budget limits.")
    elif not budgets:
        suggestions.append("Set monthly and category budgets to improve budget visibility.")
    else:
        suggestions.append("Review categories exceeding 80% of their budget limit.")
    if debt_score >= 16:
        habits.append("Low liability burden relative to your assets.")
    else:
        suggestions.append("Prioritize paying down high-interest loans or credit card dues.")
    if emergency_score >= 15:
        habits.append("Solid liquid emergency cushion built up.")
    else:
        suggestions.append("Build an emergency fund covering 3 months of average expenses.")

    return {
        "overall_score": overall,
        "savings_score": savings_score,
        "budget_score": budget_score,
        "consistency_score": consistency_score,
        "debt_score": debt_score,
        "emergency_score": emergency_score,
        "habits": habits,
        "suggestions": suggestions,
        "disclaimer": "Educational financial health indicator based on your recorded SpendWise data — not a credit score or formal financial assessment.",
    }


def evaluate_user_badges(user_id: int) -> list[UserBadge]:
    """Award achievement badges based on verified user activity."""
    today = date.today()
    awarded = {b.badge_key for b in UserBadge.query.filter_by(user_id=user_id).all()}

    goals_count = SavingsGoal.query.filter_by(user_id=user_id).count()
    progress_count = ChallengeProgress.query.filter_by(user_id=user_id).count()
    budgets = compute_budget_items(user_id, today.year, today.month)
    completed_no_spend = SavingsChallenge.query.filter_by(
        user_id=user_id, challenge_type="no_spend", status="completed"
    ).count()
    paid_bills = Bill.query.filter_by(user_id=user_id, status="paid").count()

    to_award = []
    if (goals_count > 0 or progress_count > 0) and "first_saver" not in awarded:
        to_award.append(("first_saver", "First Saver", "Created a savings goal or logged challenge savings."))
    if budgets and all(b["percentage"] <= 100.0 for b in budgets) and "budget_master" not in awarded:
        to_award.append(("budget_master", "Budget Master", "Kept all active monthly budgets within 100% limit."))
    if progress_count >= 5 and "consistent_saver" not in awarded:
        to_award.append(("consistent_saver", "Consistent Saver", "Logged 5 or more savings challenge check-ins."))
    if completed_no_spend > 0 and "no_spend_champion" not in awarded:
        to_award.append(("no_spend_champion", "No-Spend Champion", "Completed a No-Spend savings challenge."))
    if paid_bills > 0 and budgets and "financial_discipline_champion" not in awarded:
        health = compute_financial_health_score(user_id, persist=False)
        if health["overall_score"] >= 70:
            to_award.append(
                (
                    "financial_discipline_champion",
                    "Financial Discipline Champion",
                    "Achieved a 70+ educational financial health score with paid bills and active budgets.",
                )
            )

    for key, name, desc in to_award:
        db.session.add(
            UserBadge(user_id=user_id, badge_key=key, badge_name=name, description=desc)
        )
    if to_award:
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()

    return UserBadge.query.filter_by(user_id=user_id).order_by(UserBadge.earned_at.desc()).all()


def build_user_financial_snapshot(user_id: int) -> dict:
    """Gather verified, user-isolated financial numbers for the AI Assistant."""
    today = date.today()
    prev_y, prev_m = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)

    def _month_totals(y: int, m: int):
        txs = Transaction.query.filter(
            Transaction.user_id == user_id,
            extract("year", Transaction.transaction_date) == y,
            extract("month", Transaction.transaction_date) == m,
        ).all()
        inc = round(sum(t.amount_float for t in txs if t.transaction_type == "income"), 2)
        exp = round(sum(t.amount_float for t in txs if t.transaction_type == "expense"), 2)
        return inc, exp, round(inc - exp, 2), txs

    cur_inc, cur_exp, cur_sav, cur_txs = _month_totals(today.year, today.month)
    prev_inc, prev_exp, prev_sav, _ = _month_totals(prev_y, prev_m)

    cat_totals = {}
    for t in cur_txs:
        if t.transaction_type == "expense":
            cname = t.category.name if t.category else "Other"
            cat_totals[cname] = round(cat_totals.get(cname, 0.0) + t.amount_float, 2)
    top_cats = sorted(cat_totals.items(), key=lambda x: x[1], reverse=True)

    budgets = compute_budget_items(user_id, today.year, today.month)
    nearly_exhausted = [b for b in budgets if b["percentage"] >= 80.0]

    upcoming_bills = (
        Bill.query.filter(
            Bill.user_id == user_id,
            Bill.status == "pending",
            Bill.due_date >= today - timedelta(days=30),
        )
        .order_by(Bill.due_date.asc())
        .limit(5)
        .all()
    )

    nw = compute_net_worth(user_id)
    pred = compute_expense_predictions(user_id)
    health = compute_financial_health_score(user_id, persist=False)

    return {
        "month_label": today.strftime("%B %Y"),
        "prev_month_label": date(prev_y, prev_m, 1).strftime("%B %Y"),
        "current": {"income": cur_inc, "expense": cur_exp, "savings": cur_sav},
        "previous": {"income": prev_inc, "expense": prev_exp, "savings": prev_sav},
        "top_categories": top_cats,
        "budgets": budgets,
        "nearly_exhausted_budgets": nearly_exhausted,
        "upcoming_bills": [
            {
                "name": b.bill_name,
                "amount": b.amount_float,
                "due_date": b.due_date.isoformat(),
                "overdue": b.due_date < today,
            }
            for b in upcoming_bills
        ],
        "net_worth": nw,
        "prediction": pred,
        "health": health,
    }


def answer_financial_question(user_id: int, question: str, openai_key: str = "", openai_model: str = "gpt-4o-mini") -> dict:
    """Answer user financial queries strictly from verified backend calculations."""
    snap = build_user_financial_snapshot(user_id)
    q = (question or "").strip().lower()

    # Optional external OpenAI integration if configured
    if openai_key:
        try:
            system_prompt = (
                "You are SpendWise AI, a personal finance assistant. "
                "Answer ONLY using the exact JSON metrics provided below. "
                "Never invent or guess transaction amounts, passwords, or private identifiers. "
                "Clearly label forecasts and suggestions as estimates/suggestions."
            )
            body = json.dumps(
                {
                    "model": openai_model or "gpt-4o-mini",
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {
                            "role": "user",
                            "content": f"User financial summary JSON:\n{json.dumps(snap, default=str)}\n\nQuestion: {question}",
                        },
                    ],
                    "temperature": 0.2,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=body,
                headers={
                    "Authorization": f"Bearer {openai_key}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                answer_text = data["choices"][0]["message"]["content"].strip()
                return {"answer": answer_text, "source": "openai"}
        except (urllib.error.URLError, KeyError, IndexError, TimeoutError, ValueError):
            pass

    # Deterministic, trusted rule-based fallback using verified MySQL snapshot
    cur = snap["current"]
    prev = snap["previous"]
    top_cats = snap["top_categories"]

    if "most" in q or "where" in q or "top" in q or "category" in q:
        if not top_cats:
            ans = f"You have no recorded expenses for {snap['month_label']} yet."
        else:
            lines = [f"- {name}: {format_inr(val)}" for name, val in top_cats[:4]]
            ans = (
                f"In {snap['month_label']}, your highest spending category is **{top_cats[0][0]}** "
                f"at {format_inr(top_cats[0][1])}.\n\nTop categories:\n" + "\n".join(lines)
            )
    elif "compare" in q or "last month" in q or "previous" in q:
        diff = cur["expense"] - prev["expense"]
        direction = "more" if diff > 0 else "less"
        ans = (
            f"**{snap['month_label']} vs {snap['prev_month_label']}:**\n"
            f"- Income: {format_inr(cur['income'])} (prev: {format_inr(prev['income'])})\n"
            f"- Expenses: {format_inr(cur['expense'])} (prev: {format_inr(prev['expense'])}) — {format_inr(abs(diff))} {direction}\n"
            f"- Net Savings: {format_inr(cur['savings'])} (prev: {format_inr(prev['savings'])})"
        )
    elif "budget" in q or "exhaust" in q or "limit" in q:
        if not snap["budgets"]:
            ans = f"You have not set any budgets for {snap['month_label']} yet."
        elif snap["nearly_exhausted_budgets"]:
            lines = [
                f"- {b['label']}: {b['percentage']}% used ({format_inr(b['spent'])} / {format_inr(b['limit'])})"
                for b in snap["nearly_exhausted_budgets"]
            ]
            ans = "These budgets are at 80%+ utilization or exceeded:\n" + "\n".join(lines)
        else:
            ans = f"All {len(snap['budgets'])} budget(s) for {snap['month_label']} are currently under 80% utilization."
    elif "upcoming" in q or "bill" in q or "emi" in q or "due" in q:
        bills = snap["upcoming_bills"]
        if not bills:
            ans = "You have no pending or upcoming bills recorded."
        else:
            lines = [
                f"- {b['name']}: {format_inr(b['amount'])} due {b['due_date']}" + (" (OVERDUE)" if b["overdue"] else "")
                for b in bills
            ]
            ans = "Your upcoming/pending bills:\n" + "\n".join(lines)
    elif "save next" in q or "predict" in q or "forecast" in q or "next month" in q:
        pred = snap["prediction"]
        est_income = cur["income"] or prev["income"]
        est_savings = round(est_income - pred["predicted_total"], 2)
        ans = (
            f"**Estimated Next-Month Outlook** ({pred['confidence']} confidence):\n"
            f"- Predicted expenses (statistical estimate): {format_inr(pred['predicted_total'])}\n"
            f"- Based on recent income ({format_inr(est_income)}), estimated potential savings: {format_inr(est_savings)}.\n"
            f"- Basis: {pred['basis']}\n"
            f"*Note: This is a statistical estimate, not a guaranteed outcome.*"
        )
    elif "reduce" in q or "suggest" in q or "advice" in q or "tip" in q:
        tips = list(snap["health"]["suggestions"])
        if top_cats:
            tips.insert(
                0,
                f"Your largest expense is {top_cats[0][0]} ({format_inr(top_cats[0][1])}); trimming it by 10% could save ~{format_inr(top_cats[0][1] * 0.10)}/month.",
            )
        ans = "Personalized suggestions based on your data:\n" + "\n".join(f"- {t}" for t in tips)
    elif "spend" in q and ("month" in q or "much" in q):
        ans = (
            f"In {snap['month_label']}, you have spent **{format_inr(cur['expense'])}** "
            f"against **{format_inr(cur['income'])}** in income (net savings: {format_inr(cur['savings'])})."
        )
    else:
        top_str = f"{top_cats[0][0]} ({format_inr(top_cats[0][1])})" if top_cats else "None yet"
        ans = (
            f"**{snap['month_label']} Financial Summary:**\n"
            f"- Income: {format_inr(cur['income'])}\n"
            f"- Expenses: {format_inr(cur['expense'])}\n"
            f"- Monthly Savings: {format_inr(cur['savings'])}\n"
            f"- Net Worth: {format_inr(snap['net_worth']['net_worth'])}\n"
            f"- Top Expense Category: {top_str}\n"
            f"- Educational Financial Health Score: {snap['health']['overall_score']}/100"
        )

    return {"answer": ans, "source": "rule_engine"}
