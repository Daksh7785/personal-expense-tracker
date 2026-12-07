from flask import Blueprint

predictions_bp = Blueprint("predictions", __name__, url_prefix="/predictions")

from app.predictions import routes  # noqa: E402, F401
