import re
from pathlib import Path

import pytest

from database.db import create_user, get_db

EMAIL = "demo@example.com"
PASSWORD = "demo1234"
CSS_PATH = Path(__file__).resolve().parent.parent / "static" / "css" / "profile.css"


@pytest.fixture
def user_id(db_path):
    return create_user("Demo User", EMAIL, PASSWORD, db_path)


def _login(client, user_id):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id


def _set_created_at(db_path, user_id, value):
    conn = get_db(db_path)
    try:
        conn.execute("UPDATE users SET created_at = ? WHERE id = ?", (value, user_id))
        conn.commit()
    finally:
        conn.close()


def test_profile_guest_redirects_to_login(client):
    resp = client.get("/profile")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_profile_renders_for_logged_in_user(client, user_id):
    _login(client, user_id)
    resp = client.get("/profile")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "coming in Step 4" not in html
    assert "Your spending" in html


def test_profile_shows_name_email_and_member_since(client, db_path, user_id):
    _set_created_at(db_path, user_id, "2026-12-12 10:30:00")
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert "Demo User" in html
    assert EMAIL in html
    assert "Member since" in html
    assert "12 Dec 2026" in html


def test_profile_does_not_leak_password_or_hash(client, db_path, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert PASSWORD not in html
    assert "password" not in html.lower()
    assert "pbkdf2" not in html
    assert "scrypt" not in html


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Demo User", "DU"),
        ("Cher", "C"),
        ("Mary Ann Smith", "MS"),
    ],
)
def test_profile_avatar_initials(client, db_path, name, expected):
    uid = create_user(name, "initials@example.com", PASSWORD, db_path)
    _login(client, uid)
    html = client.get("/profile").get_data(as_text=True)
    match = re.search(r'class="profile-avatar"[^>]*>([^<]*)<', html)
    assert match is not None
    assert match.group(1).strip() == expected


def test_profile_extends_base_and_links_profile_css(client, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert "profile.css" in html
    assert "nav-brand" in html
    assert "footer" in html


def test_profile_deleted_user_returns_404(client, db_path, user_id):
    _login(client, user_id)
    conn = get_db(db_path)
    try:
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
    finally:
        conn.close()
    assert client.get("/profile").status_code == 404


def test_profile_css_has_no_hex_colours():
    css_dir = CSS_PATH.parent
    for css_file in sorted(css_dir.glob("profile*.css")):
        css = css_file.read_text(encoding="utf-8")
        assert re.search(r"#[0-9a-fA-F]{3,8}\b", css) is None, css_file.name


def _add_expense(db_path, user_id, amount, category, day, description=None):
    conn = get_db(db_path)
    try:
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, day, description),
        )
        conn.commit()
    finally:
        conn.close()


def test_profile_shows_summary_stats(client, db_path, user_id):
    _add_expense(db_path, user_id, 100, "Food", "2026-12-01")
    _add_expense(db_path, user_id, 300, "Bills", "2026-12-05")
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert "₹400.00" in html
    assert "Bills" in html  # top category


def test_profile_shows_category_percentages(client, db_path, user_id):
    _add_expense(db_path, user_id, 100, "Food", "2026-12-01")
    _add_expense(db_path, user_id, 300, "Bills", "2026-12-05")
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert "25%" in html
    assert "75%" in html


def test_profile_shows_transactions(client, db_path, user_id):
    _add_expense(db_path, user_id, 180, "Food", "2026-12-01", "Lunch thali")
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert "Lunch thali" in html
    assert "₹180.00" in html


def test_profile_date_filter_narrows_results(client, db_path, user_id):
    _add_expense(db_path, user_id, 100, "Food", "2026-12-01", "Early lunch")
    _add_expense(db_path, user_id, 300, "Bills", "2026-12-05", "Power bill")
    _login(client, user_id)
    html = client.get("/profile?date_from=2026-12-04").get_data(as_text=True)
    assert "₹300.00" in html
    assert "Power bill" in html
    assert "Early lunch" not in html


def test_profile_invalid_date_range_flashes_error(client, db_path, user_id):
    _add_expense(db_path, user_id, 100, "Food", "2026-12-01")
    _login(client, user_id)
    resp = client.get("/profile?date_from=2026-12-10&date_to=2026-12-01")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "Start date must be before end date." in html
    assert "₹100.00" in html


def test_profile_empty_state(client, user_id):
    _login(client, user_id)
    html = client.get("/profile").get_data(as_text=True)
    assert "₹0.00" in html
    assert "No expenses in this range." in html
    assert "No transactions in this range." in html
