import os
import secrets
import sqlite3
from datetime import date, timedelta

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import check_password_hash

from database.db import (
    create_user,
    get_category_breakdown,
    get_db,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
    update_profile_image,
)

app = Flask(__name__)
# Dev-only secret for flash(). Replace with an environment variable before deploying.
app.secret_key = "dev-only-secret-change-me"

# Multipart overhead is allowed on top of the 2 MB image limit.
MAX_AVATAR_BYTES = 2 * 1024 * 1024
MAX_CONTENT_LENGTH = MAX_AVATAR_BYTES + 64 * 1024
app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH
UPLOAD_DIR = os.path.join(app.static_folder, "uploads")


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


def _validate_registration(name, email, password, confirm_password):
    """Return an error message for invalid registration input, or None if valid."""
    if not all([name, email, password, confirm_password]):
        return "All fields are required."
    if password != confirm_password:
        return "Passwords do not match."
    return None


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("landing"))

    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")

    error = _validate_registration(name, email, password, confirm_password)
    if error:
        flash(error, "error")
        return render_template("register.html", name=name, email=email)

    try:
        create_user(name, email, password)
    except sqlite3.IntegrityError:
        flash("Email already registered.", "error")
        return render_template("register.html", name=name, email=email)

    flash("Account created. Please sign in.", "success")
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not email or not password:
        flash("Email and password are required.", "error")
        return render_template("login.html", email=email)

    user = get_user_by_email(email)
    if user is None or not check_password_hash(user["password_hash"], password):
        flash("Invalid email or password.", "error")
        return render_template("login.html", email=email)

    session.clear()
    session["user_id"] = user["id"]
    return redirect(url_for("profile"))


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


def _parse_date(value):
    """Return value as an ISO date string if it is a valid date, else None."""
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def _friendly_date(value):
    """Return an ISO date as e.g. '4 Dec 2026' for display, or value unchanged if it is not a date."""
    if not value:
        return value
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return value
    return f"{parsed.day} {parsed.strftime('%b %Y')}"


app.add_template_filter(_friendly_date, "friendly_date")


def _active_preset(date_from, date_to, today):
    """Return the preset name matching the ISO range, or None.

    'all' when no dates are set. When ranges coincide, the order is month, 30d, year.
    """
    if date_from is None and date_to is None:
        return "all"
    if date_to != today.isoformat():
        return None
    presets = (
        ("month", today.replace(day=1)),
        ("30d", today - timedelta(days=29)),
        ("year", today.replace(month=1, day=1)),
    )
    for name, start in presets:
        if date_from == start.isoformat():
            return name
    return None


@app.route("/profile")
def profile():
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    user = get_user_by_id(user_id)
    if user is None:
        abort(404)

    date_from = _parse_date(request.args.get("date_from"))
    date_to = _parse_date(request.args.get("date_to"))
    if date_from and date_to and date_from > date_to:
        flash("Start date must be before end date.", "error")
        date_from = date_to = None
    elif request.args.get("apply") and not date_from and not date_to:
        flash("Please select a date range before applying filters.", "error")

    return render_template(
        "profile.html",
        user=user,
        stats=get_summary_stats(user_id, date_from, date_to),
        expenses=get_recent_transactions(user_id, date_from, date_to),
        categories=get_category_breakdown(user_id, date_from, date_to),
        date_from=date_from,
        date_to=date_to,
        active_preset=_active_preset(date_from, date_to, date.today()),
    )


def _detect_image_ext(data):
    """Return the file extension for PNG/JPEG/WebP bytes (by magic number), else None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def _save_avatar_file(user_id, data, ext):
    """Write avatar bytes into UPLOAD_DIR under a generated name and return that name."""
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    filename = f"{user_id}-{secrets.token_hex(16)}{ext}"
    with open(os.path.join(UPLOAD_DIR, filename), "wb") as handle:
        handle.write(data)
    return filename


def _delete_avatar_file(filename):
    """Remove a previously saved avatar file if it still exists."""
    path = os.path.join(UPLOAD_DIR, os.path.basename(filename))
    if os.path.isfile(path):
        os.remove(path)


@app.route("/profile/picture", methods=["POST"])
def upload_profile_picture():
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    upload = request.files.get("avatar")
    data = upload.read(MAX_AVATAR_BYTES + 1) if upload else b""
    if not data:
        flash("Please choose an image to upload.", "error")
        return redirect(url_for("profile"))
    if len(data) > MAX_AVATAR_BYTES:
        flash("Image must be 2 MB or smaller.", "error")
        return redirect(url_for("profile"))

    ext = _detect_image_ext(data)
    if ext is None:
        flash("Please upload a PNG, JPEG or WebP image.", "error")
        return redirect(url_for("profile"))

    user = get_user_by_id(user_id)
    if user is None:
        abort(404)

    new_filename = _save_avatar_file(user_id, data, ext)
    try:
        update_profile_image(user_id, new_filename)
    except Exception:
        _delete_avatar_file(new_filename)
        raise

    if user["profile_image"]:
        _delete_avatar_file(user["profile_image"])

    flash("Profile picture updated.", "success")
    return redirect(url_for("profile"))


@app.errorhandler(RequestEntityTooLarge)
def request_too_large(error):
    if request.path == url_for("upload_profile_picture"):
        flash("Image must be 2 MB or smaller.", "error")
        return redirect(url_for("profile"))
    return error


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/analytics")
def analytics():
    if session.get("user_id") is None:
        return redirect(url_for("login"))
    return render_template("analytics.html")


@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    with app.app_context():
        init_db()
        seed_db()
    app.run(debug=True, port=5001)
