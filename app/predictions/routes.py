from flask import render_template
from flask_login import current_user, login_required

from app.intelligence_engine import compute_expense_predictions
from app.predictions import predictions_bp


@predictions_bp.route("/")
@login_required
def index():
    prediction = compute_expense_predictions(current_user.id)
    return render_template("predictions.html", prediction=prediction)
