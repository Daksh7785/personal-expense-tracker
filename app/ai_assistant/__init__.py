from flask import Blueprint

ai_bp = Blueprint("ai_assistant", __name__, url_prefix="/ai-assistant")

from app.ai_assistant import routes  # noqa: E402, F401
