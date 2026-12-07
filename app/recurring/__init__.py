from flask import Blueprint

recurring_bp = Blueprint("recurring", __name__, url_prefix="/recurring")

from app.recurring import routes  # noqa: E402, F401
