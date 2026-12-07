from flask import Blueprint

wallets_bp = Blueprint("wallets", __name__, url_prefix="/wallets")

from app.wallets import routes  # noqa: E402, F401
