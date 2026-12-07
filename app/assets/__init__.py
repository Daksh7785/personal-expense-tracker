from flask import Blueprint

assets_bp = Blueprint("assets", __name__, url_prefix="/net-worth")

from app.assets import routes  # noqa: E402, F401
