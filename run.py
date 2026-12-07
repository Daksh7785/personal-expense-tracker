import os

from app import create_app
from app.extensions import db

app = create_app()

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    debug_mode = os.getenv("FLASK_ENV", "development").lower() == "development"
    app.run(host="127.0.0.1", port=5000, debug=debug_mode, threaded=True)
