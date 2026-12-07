from flask import current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.ai_assistant import ai_bp
from app.extensions import db
from app.intelligence_engine import answer_financial_question
from app.models import ChatHistory

SAMPLE_PROMPTS = (
    "How much did I spend this month?",
    "Where am I spending the most?",
    "Compare this month with last month.",
    "How much can I save next month?",
    "Which budget is nearly exhausted?",
    "What are my upcoming payments?",
    "Give me a monthly financial summary.",
    "Suggest ways to reduce unnecessary expenses.",
)


@ai_bp.route("/")
@login_required
def index():
    messages = (
        ChatHistory.query.filter_by(user_id=current_user.id)
        .order_by(ChatHistory.created_at.asc(), ChatHistory.id.asc())
        .all()
    )
    return render_template(
        "ai_assistant.html",
        messages=messages,
        sample_prompts=SAMPLE_PROMPTS,
        ai_configured=bool(current_app.config.get("OPENAI_API_KEY")),
    )


@ai_bp.route("/ask", methods=["POST"])
@login_required
def ask():
    question = (request.form.get("question") or "").strip()
    if not question and request.is_json:
        question = ((request.get_json(silent=True) or {}).get("question") or "").strip()

    if not question:
        if request.is_json:
            return jsonify({"error": "Question cannot be empty."}), 400
        flash("Please enter a financial question.", "warning")
        return redirect(url_for("ai_assistant.index")), 400

    res = answer_financial_question(
        current_user.id,
        question,
        openai_key=current_app.config.get("OPENAI_API_KEY", ""),
        openai_model=current_app.config.get("OPENAI_MODEL", "gpt-4o-mini"),
    )

    db.session.add(ChatHistory(user_id=current_user.id, role="user", message=question))
    db.session.add(
        ChatHistory(user_id=current_user.id, role="assistant", message=res["answer"])
    )
    db.session.commit()

    if request.is_json or request.headers.get("X-Requested-With") == "fetch":
        return jsonify({"question": question, "answer": res["answer"], "source": res["source"]})
    return redirect(url_for("ai_assistant.index"))


@ai_bp.route("/clear", methods=["POST"])
@login_required
def clear_history():
    ChatHistory.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    flash("Chat history cleared.", "info")
    return redirect(url_for("ai_assistant.index"))
