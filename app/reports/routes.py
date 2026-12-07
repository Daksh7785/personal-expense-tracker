import io
from datetime import date

from flask import Response, render_template, request
from flask_login import current_user, login_required
from openpyxl import Workbook
from openpyxl.styles import Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.intelligence_engine import compute_financial_health_score
from app.models import Category, Transaction
from app.reports import reports_bp
from app.utils import compute_budget_items, month_bounds, parse_iso_date


def _resolve_report_range(args):
    today = date.today()
    mode = (args.get("period_type") or "monthly").strip().lower()
    if mode == "yearly":
        y_raw = (args.get("year") or "").strip()
        y = int(y_raw) if y_raw.isdigit() and 2000 <= int(y_raw) <= 2100 else today.year
        return date(y, 1, 1), date(y, 12, 31), f"Annual Report {y}", y, 12
    if mode == "custom":
        s = parse_iso_date(args.get("start_date"), fallback=date(today.year, today.month, 1))
        e = parse_iso_date(args.get("end_date"), fallback=today)
        if s > e:
            s, e = e, s
        return s, e, f"{s.isoformat()} to {e.isoformat()}", e.year, e.month

    month_raw = (args.get("month") or "").strip()
    if month_raw and "-" in month_raw:
        p = month_raw.split("-", 1)
        if p[0].isdigit() and p[1].isdigit():
            y, m = int(p[0]), int(p[1])
            if 2000 <= y <= 2100 and 1 <= m <= 12:
                s, e = month_bounds(y, m)
                return s, e, s.strftime("%B %Y"), y, m
    s, e = month_bounds(today.year, today.month)
    return s, e, s.strftime("%B %Y"), today.year, today.month


@reports_bp.route("/")
@login_required
def index():
    today = date.today()
    return render_template(
        "reports.html",
        today_iso=today.isoformat(),
        current_month=today.strftime("%Y-%m"),
        current_year=today.year,
    )


@reports_bp.route("/pdf")
@login_required
def download_pdf():
    start_date, end_date, label, ref_y, ref_m = _resolve_report_range(request.args)
    txs = (
        Transaction.query.filter(
            Transaction.user_id == current_user.id,
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date <= end_date,
        )
        .order_by(Transaction.transaction_date.desc())
        .all()
    )

    total_income = round(sum(t.amount_float for t in txs if t.transaction_type == "income"), 2)
    total_expense = round(sum(t.amount_float for t in txs if t.transaction_type == "expense"), 2)
    net_savings = round(total_income - total_expense, 2)

    cat_totals = {}
    for t in txs:
        if t.transaction_type == "expense":
            cname = t.category.name if t.category else "Other"
            cat_totals[cname] = round(cat_totals.get(cname, 0.0) + t.amount_float, 2)
    sorted_cats = sorted(cat_totals.items(), key=lambda x: x[1], reverse=True)

    budgets = compute_budget_items(current_user.id, ref_y, ref_m)
    health = compute_financial_health_score(current_user.id, persist=False)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=f"SpendWise Report - {label}")
    styles = getSampleStyleSheet()
    story = [
        Paragraph("SpendWise – Financial Report", styles["Title"]),
        Paragraph(f"User: {current_user.full_name} ({current_user.email})", styles["Normal"]),
        Paragraph(f"Reporting Period: {label} ({start_date.isoformat()} to {end_date.isoformat()})", styles["Normal"]),
        Spacer(1, 14),
        Paragraph("Financial Summary", styles["Heading2"]),
    ]

    summary_table = Table(
        [
            ["Metric", "Amount (INR)"],
            ["Total Income", f"INR {total_income:,.2f}"],
            ["Total Expenses", f"INR {total_expense:,.2f}"],
            ["Net Savings", f"INR {net_savings:,.2f}"],
            ["Educational Health Score", f"{health['overall_score']} / 100"],
        ],
        colWidths=[240, 200],
    )
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4F46E5")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.extend([summary_table, Spacer(1, 14), Paragraph("Category-wise Spending", styles["Heading2"])])

    if sorted_cats:
        cat_data = [["Category", "Spent (INR)", "Share %"]]
        for cname, cval in sorted_cats:
            share = round((cval / total_expense) * 100, 1) if total_expense > 0 else 0.0
            cat_data.append([cname, f"INR {cval:,.2f}", f"{share}%"])
        cat_table = Table(cat_data, colWidths=[200, 140, 100])
        cat_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("PADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(cat_table)
    else:
        story.append(Paragraph("No expenses recorded in this period.", styles["Normal"]))

    story.extend([Spacer(1, 14), Paragraph("Budget Performance", styles["Heading2"])])
    if budgets:
        b_data = [["Budget", "Limit (INR)", "Spent (INR)", "Utilization"]]
        for b in budgets:
            b_data.append(
                [b["label"], f"INR {b['limit']:,.2f}", f"INR {b['spent']:,.2f}", f"{b['percentage']}%"]
            )
        b_table = Table(b_data, colWidths=[170, 100, 100, 70])
        b_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0EA5E9")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("PADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(b_table)
    else:
        story.append(Paragraph("No budgets configured for the reference month.", styles["Normal"]))

    story.extend([Spacer(1, 14), Paragraph("Insights & Suggestions", styles["Heading2"])])
    for item in health["habits"] + health["suggestions"]:
        story.append(Paragraph(f"• {item}", styles["Normal"]))

    doc.build(story)
    return Response(
        buf.getvalue(),
        mimetype="application/pdf",
        headers={"Content-Disposition": "attachment; filename=spendwise_report.pdf"},
    )


@reports_bp.route("/excel")
@login_required
def download_excel():
    start_date, end_date, label, ref_y, ref_m = _resolve_report_range(request.args)
    txs = (
        Transaction.query.filter(
            Transaction.user_id == current_user.id,
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date <= end_date,
        )
        .order_by(Transaction.transaction_date.desc())
        .all()
    )

    wb = Workbook()
    ws_sum = wb.active
    ws_sum.title = "Summary"
    ws_sum.append(["SpendWise Financial Report", label])
    ws_sum.append(["User", current_user.full_name])
    ws_sum.append(["Start Date", start_date.isoformat()])
    ws_sum.append(["End Date", end_date.isoformat()])

    total_income = round(sum(t.amount_float for t in txs if t.transaction_type == "income"), 2)
    total_expense = round(sum(t.amount_float for t in txs if t.transaction_type == "expense"), 2)
    ws_sum.append(["Total Income", total_income])
    ws_sum.append(["Total Expenses", total_expense])
    ws_sum.append(["Net Savings", round(total_income - total_expense, 2)])
    ws_sum["A1"].font = Font(bold=True, size=13)

    ws_tx = wb.create_sheet("Transactions")
    ws_tx.append(["Date", "Title", "Type", "Category", "Wallet", "Payment Method", "Amount", "Description"])
    for cell in ws_tx[1]:
        cell.font = Font(bold=True)
    for t in txs:
        ws_tx.append(
            [
                t.transaction_date.isoformat(),
                t.title,
                t.transaction_type,
                t.category.name if t.category else "",
                t.wallet.name if t.wallet else "—",
                t.payment_method,
                t.amount_float,
                t.description or "",
            ]
        )

    ws_b = wb.create_sheet("Budgets")
    ws_b.append(["Budget", "Limit", "Spent", "Remaining", "Utilization %", "Status"])
    for cell in ws_b[1]:
        cell.font = Font(bold=True)
    for b in compute_budget_items(current_user.id, ref_y, ref_m):
        ws_b.append(
            [b["label"], b["limit"], b["spent"], b["remaining"], b["percentage"], b["status"]]
        )

    out = io.BytesIO()
    wb.save(out)
    return Response(
        out.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=spendwise_report.xlsx"},
    )
