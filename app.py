import os
import secrets
import sqlite3
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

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
    EXPENSE_CATEGORIES,
    create_expense,
    create_user,
    get_category_breakdown,
    get_db,
    get_expense_for_user,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
    update_expense,
    update_profile_image,
)

app = Flask(__name__)
# Dev-only secret for flash(). Replace with an environment variable before deploying.
app.secret_key = "dev-only-secret-change-me"
# Session cookie: not readable from JavaScript, and not sent on cross-site POSTs.
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# Multipart overhead is allowed on top of the 2 MB image limit.
MAX_AVATAR_BYTES = 2 * 1024 * 1024
MAX_CONTENT_LENGTH = MAX_AVATAR_BYTES + 64 * 1024
app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH
UPLOAD_DIR = os.path.join(app.static_folder, "uploads")

MAX_DESCRIPTION_LEN = 200
MAX_EXPENSE_AMOUNT = Decimal("9999999999.99")
# ISO strings compare correctly, so dates are checked without re-parsing.
MIN_EXPENSE_DATE = "2000-01-01"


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


def _parse_amount(raw):
    """Return raw as a positive Decimal with at most 2 decimal places, or None.

    Decimal() ignores surrounding whitespace, so callers need not strip.
    """
    if not raw:
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return None
    if not value.is_finite() or value <= 0 or value > MAX_EXPENSE_AMOUNT:
        return None
    # normalize() drops trailing zeros, so "1.500" is accepted as 1.5.
    if value.normalize().as_tuple().exponent < -2:
        return None
    return value


def _validate_expense(amount, category, iso_date, description):
    """Return an error message for invalid expense input, or None if valid.

    Takes values the route has already parsed: a Decimal amount or None,
    a normalised ISO date or None, and a stripped description.
    """
    if amount is None:
        return "Enter an amount greater than 0 with at most 2 decimal places."
    if category not in EXPENSE_CATEGORIES:
        return "Please choose a valid category."
    if iso_date is None:
        return "Enter a valid date."
    if iso_date > date.today().isoformat():
        return "The date cannot be in the future."
    if iso_date < MIN_EXPENSE_DATE:
        return "Enter a date from 2000 onwards."
    if len(description) > MAX_DESCRIPTION_LEN:
        return f"Description must be {MAX_DESCRIPTION_LEN} characters or fewer."
    return None


def _render_add_expense(values, today):
    """Render the add-expense form with the given field values."""
    return render_template(
        "add_expense.html",
        categories=EXPENSE_CATEGORIES,
        today=today,
        max_description_len=MAX_DESCRIPTION_LEN,
        values=values,
    )


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    # A session can outlive its user row (e.g. after a DB reset): clear it and log in again.
    if get_user_by_id(user_id) is None:
        session.clear()
        return redirect(url_for("login"))

    today = date.today().isoformat()
    if request.method == "GET":
        return _render_add_expense(
            {"amount": "", "category": "", "date": today, "description": ""},
            today,
        )

    values = {
        "amount": request.form.get("amount", "").strip(),
        "category": request.form.get("category", ""),
        "date": request.form.get("date", ""),
        "description": request.form.get("description", "").strip(),
    }
    amount = _parse_amount(values["amount"])
    iso_date = _parse_date(values["date"])
    error = _validate_expense(amount, values["category"], iso_date, values["description"])
    if error:
        flash(error, "error")
        return _render_add_expense(values, today)

    # Stored as REAL; Decimal is used only for validation.
    create_expense(
        user_id,
        float(amount),
        values["category"],
        iso_date,
        values["description"] or None,
    )
    flash("Expense added.", "success")
    return redirect(url_for("profile"))


def _render_edit_expense(expense_id, values, today):
    """Render the edit-expense form for one expense with the given field values."""
    return render_template(
        "edit_expense.html",
        expense_id=expense_id,
        categories=EXPENSE_CATEGORIES,
        today=today,
        max_description_len=MAX_DESCRIPTION_LEN,
        values=values,
    )


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
def edit_expense(id):
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    # A session can outlive its user row (e.g. after a DB reset): clear it and log in again.
    if get_user_by_id(user_id) is None:
        session.clear()
        return redirect(url_for("login"))

    # Ownership is checked before the form is read, so invalid POSTs to
    # missing or foreign expenses still return 404 and reveal nothing.
    expense = get_expense_for_user(id, user_id)
    if expense is None:
        abort(404)

    today = date.today().isoformat()
    if request.method == "GET":
        return _render_edit_expense(
            id,
            {
                # Two decimals so the value satisfies the number input's step="0.01".
                "amount": f"{expense['amount']:.2f}",
                "category": expense["category"],
                "date": expense["date"],
                "description": expense["description"] or "",
            },
            today,
        )

    values = {
        "amount": request.form.get("amount", "").strip(),
        "category": request.form.get("category", ""),
        "date": request.form.get("date", ""),
        "description": request.form.get("description", "").strip(),
    }
    amount = _parse_amount(values["amount"])
    iso_date = _parse_date(values["date"])
    error = _validate_expense(amount, values["category"], iso_date, values["description"])
    if error:
        flash(error, "error")
        return _render_edit_expense(id, values, today)

    # update_expense() re-checks ownership, so 0 rows means the expense
    # was removed or reassigned after the fetch above.
    changed = update_expense(
        id,
        user_id,
        float(amount),
        values["category"],
        iso_date,
        values["description"] or None,
    )
    if changed == 0:
        abort(404)

    flash("Expense updated.", "success")
    return redirect(url_for("profile"))


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    with app.app_context():
        init_db()
        seed_db()
    app.run(debug=True, port=5001)
