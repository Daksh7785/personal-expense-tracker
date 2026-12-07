import os
import uuid

from flask import (
    current_app,
    flash,
    redirect,
    render_template,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required
from PIL import Image, UnidentifiedImageError
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import Receipt, Transaction
from app.receipts import receipts_bp

EXTENSION_MIME_MAP = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "pdf": "application/pdf",
}


def save_receipt_file(file_storage, user_id: int, transaction_id: int | None = None) -> Receipt:
    """Validate extension + file contents, store safely with UUID filename, and return Receipt row."""
    if not file_storage or not file_storage.filename:
        raise ValueError("No file provided.")

    orig_name = secure_filename(file_storage.filename)
    if "." not in orig_name:
        raise ValueError("Receipt file must have an extension (.jpg, .jpeg, .png, .pdf).")

    ext = orig_name.rsplit(".", 1)[1].lower()
    allowed = current_app.config.get("ALLOWED_RECEIPT_EXTENSIONS", {"jpg", "jpeg", "png", "pdf"})
    if ext not in allowed:
        raise ValueError("Unsupported file type. Allowed formats: JPG, JPEG, PNG, PDF.")

    data = file_storage.read()
    max_bytes = current_app.config.get("MAX_CONTENT_LENGTH", 5 * 1024 * 1024)
    if not data or len(data) > max_bytes:
        raise ValueError("Receipt file is empty or exceeds the 5 MB size limit.")

    # Verify magic bytes / image structure (never trust filename alone)
    if ext == "pdf":
        if not data.startswith(b"%PDF-"):
            raise ValueError("Invalid PDF receipt file.")
    else:
        import io

        try:
            img = Image.open(io.BytesIO(data))
            img.verify()
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise ValueError("Invalid or corrupted image receipt.") from exc

    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)
    stored_name = f"{user_id}_{uuid.uuid4().hex}.{ext}"
    target_path = os.path.join(upload_dir, stored_name)
    with open(target_path, "wb") as fp:
        fp.write(data)

    receipt = Receipt(
        user_id=user_id,
        transaction_id=transaction_id,
        original_filename=orig_name[:255],
        stored_filename=stored_name,
        mime_type=EXTENSION_MIME_MAP.get(ext, "application/octet-stream"),
        file_size=len(data),
    )
    db.session.add(receipt)
    return receipt


@receipts_bp.route("/")
@login_required
def index():
    receipts = (
        Receipt.query.filter_by(user_id=current_user.id)
        .order_by(Receipt.uploaded_at.desc())
        .all()
    )
    transactions = (
        Transaction.query.filter_by(user_id=current_user.id)
        .order_by(Transaction.transaction_date.desc())
        .limit(50)
        .all()
    )
    return render_template("receipts.html", receipts=receipts, transactions=transactions)


@receipts_bp.route("/upload", methods=["POST"])
@login_required
def upload():
    from flask import request

    tx_raw = (request.form.get("transaction_id") or "").strip()
    tx_id = None
    if tx_raw:
        if not tx_raw.isdigit():
            flash("Invalid transaction selected.", "danger")
            return redirect(url_for("receipts.index")), 400
        tx = Transaction.query.filter_by(id=int(tx_raw), user_id=current_user.id).first()
        if not tx:
            flash("Transaction not found.", "danger")
            return redirect(url_for("receipts.index")), 404
        tx_id = tx.id

    try:
        save_receipt_file(request.files.get("receipt"), current_user.id, tx_id)
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("receipts.index")), 400

    flash("Receipt uploaded securely.", "success")
    return redirect(url_for("receipts.index"))


@receipts_bp.route("/<int:rid>/view")
@login_required
def view_receipt(rid: int):
    receipt = Receipt.query.filter_by(id=rid, user_id=current_user.id).first()
    if not receipt:
        flash("Receipt not found.", "danger")
        return redirect(url_for("receipts.index")), 404
    return send_from_directory(
        current_app.config["UPLOAD_FOLDER"],
        receipt.stored_filename,
        mimetype=receipt.mime_type,
        as_attachment=False,
    )


@receipts_bp.route("/<int:rid>/download")
@login_required
def download_receipt(rid: int):
    receipt = Receipt.query.filter_by(id=rid, user_id=current_user.id).first()
    if not receipt:
        flash("Receipt not found.", "danger")
        return redirect(url_for("receipts.index")), 404
    return send_from_directory(
        current_app.config["UPLOAD_FOLDER"],
        receipt.stored_filename,
        mimetype=receipt.mime_type,
        as_attachment=True,
        download_name=receipt.original_filename,
    )


@receipts_bp.route("/<int:rid>/delete", methods=["POST"])
@login_required
def delete_receipt(rid: int):
    receipt = Receipt.query.filter_by(id=rid, user_id=current_user.id).first()
    if not receipt:
        flash("Receipt not found.", "danger")
        return redirect(url_for("receipts.index")), 404

    path = os.path.join(current_app.config["UPLOAD_FOLDER"], receipt.stored_filename)
    db.session.delete(receipt)
    db.session.commit()
    if os.path.exists(path):
        os.remove(path)
    flash("Receipt deleted.", "info")
    return redirect(url_for("receipts.index"))
